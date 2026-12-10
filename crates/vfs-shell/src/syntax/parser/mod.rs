//! A recursive-descent parser for the bash language over the bytes of a
//! line. Every descent checks the depth budget first, so no input can
//! overflow the stack; every word and operator counts against the token
//! budget; a here-document body is read at the newline that ends its line.

use std::rc::Rc;

use super::ast::{
    AndOr, Arg, ArrayElement, AssignValue, Assignment, CaseArm, CaseEnd, Command, CompoundCommand,
    CondExpr, Connector, DefaultKind, FunctionDef, HereDoc, List, ListItem, Param, ParamExp,
    ParamOp, Pipeline, RedirFd, RedirOp, RedirTarget, Redirect, ReplaceKind, Script, SimpleCommand,
    Span, Stage, Word, WordPart,
};
use super::{BudgetKey, ParseError, ParseLimits, Position, SyntaxError};

type Parsed<T> = Result<T, ParseError>;

/// Command names refused before anything runs, with their reasons.
pub const REFUSED: &[(&str, &str)] = &[
    (
        "eval",
        "dynamic evaluation: a line is parsed whole before it runs",
    ),
    (
        "source",
        "dynamic evaluation: a line is parsed whole before it runs",
    ),
    (
        ".",
        "dynamic evaluation: a line is parsed whole before it runs",
    ),
    ("exec", "process replacement has no meaning inside one call"),
    ("trap", "signals have no meaning inside one call"),
    ("jobs", "job control past the call is not supported"),
    ("fg", "job control past the call is not supported"),
    ("bg", "job control past the call is not supported"),
    ("disown", "job control past the call is not supported"),
    ("suspend", "job control past the call is not supported"),
    (
        "alias",
        "aliases are not expanded in a non-interactive shell",
    ),
    (
        "unalias",
        "aliases are not expanded in a non-interactive shell",
    ),
];

/// What a syntax error may name as wanted: a token as bash spells it, or a class of text in
/// angle brackets, which no token of bash can be.
pub const EXPECTED: &[&str] = &[
    "fi",
    "then",
    "do",
    "done",
    "esac",
    "in",
    "}",
    ")",
    "]]",
    "]",
    "))",
    ";",
    "=",
    "'",
    "\"",
    "`",
    "<command>",
    "<compound command>",
    "<word>",
    "<name>",
    "<pattern>",
    "<end of command>",
];

/// Builtins whose `name=value` arguments are assignments.
const DECLARATIONS: &[&str] = &["declare", "typeset", "local", "export", "readonly"];

/// Bytes counted for each node the parser builds, beside its text.
const NODE_BYTES: usize = 48;

/// Parse a whole line to a tree, or name the first thing wrong with it.
pub fn parse(source: &str, limits: &ParseLimits) -> Parsed<Script> {
    if source.len() > limits.source_bytes {
        return Err(ParseError::Budget(
            BudgetKey::SourceBytes,
            limits.source_bytes as u64,
        ));
    }
    let mut parser = Parser::new(source, 0, limits, 0);
    parser.whole = true;
    let body = parser.parse_list()?;
    parser.skip_blanks_and_newlines()?;
    if !parser.at_end() {
        return Err(parser.unexpected(&["<end of command>"]));
    }
    parser.finish_heredocs()?;
    let line_starts = line_starts(source);
    Ok(Script {
        body,
        line_starts,
        heredocs: parser.heredocs.into_iter().map(|slot| slot.doc).collect(),
        footprint: parser.footprint,
    })
}

/// The byte offset of the start of every line of `source`.
pub fn line_starts(source: &str) -> Vec<u32> {
    let mut starts = vec![0];
    for (index, byte) in source.bytes().enumerate() {
        if byte == b'\n' {
            starts.push(u32::try_from(index.saturating_add(1)).unwrap_or(u32::MAX));
        }
    }
    starts
}

// ---------------------------------------------------------------------------
// The parser state
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, PartialEq, Eq)]
enum WordMode {
    Normal,
    /// The right side of `=~`: parentheses and `|` belong to the word.
    Regex,
}

/// Where a run of word text stops, inside `${...}`, `$((...))` or a subscript.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Inner {
    /// A parameter word: stops at any byte in `stops` at depth zero.
    Param,
    /// An arithmetic body: stops at `))` at depth zero.
    Arith,
    /// A subscript: stops at `]` at depth zero.
    Subscript,
    /// An unquoted here-document body: only `$`, backquote and backslash are special.
    HereDoc,
}

struct PendingDoc {
    delimiter: String,
    strip_tabs: bool,
    quoted: bool,
    index: usize,
    /// The line of its `<<`.
    line: u32,
}

struct DocSlot {
    doc: HereDoc,
}

struct Saved {
    pos: usize,
    depth: u32,
    pending: usize,
    heredocs: usize,
}

struct Parser<'a> {
    src: &'a str,
    bytes: &'a [u8],
    pos: usize,
    /// Added to every offset, for a parser over a piece of a larger source.
    base: u32,
    limits: &'a ParseLimits,
    depth: u32,
    tokens: u32,
    footprint: usize,
    pending: Vec<PendingDoc>,
    heredocs: Vec<DocSlot>,
    line_starts: Vec<u32>,
    /// Whether this parser reads the whole line, not a piece of it read on its own.
    whole: bool,
    /// How many `${ list; }` enclose the cursor: there a `}` ends a list whatever follows it.
    function_subs: u32,
}

impl<'a> Parser<'a> {
    fn new(src: &'a str, base: u32, limits: &'a ParseLimits, depth: u32) -> Parser<'a> {
        Parser {
            src,
            bytes: src.as_bytes(),
            pos: 0,
            base,
            limits,
            depth,
            tokens: 0,
            footprint: 0,
            pending: Vec::new(),
            heredocs: Vec::new(),
            line_starts: line_starts(src),
            whole: false,
            function_subs: 0,
        }
    }

    // -- bytes ---------------------------------------------------------------

    fn peek(&self) -> Option<u8> {
        self.bytes.get(self.pos).copied()
    }

    fn peek_at(&self, ahead: usize) -> Option<u8> {
        self.bytes.get(self.pos.saturating_add(ahead)).copied()
    }

    fn at_end(&self) -> bool {
        self.pos >= self.bytes.len()
    }

    fn bump(&mut self, count: usize) {
        self.pos = self.pos.saturating_add(count).min(self.bytes.len());
    }

    fn starts_with(&self, text: &str) -> bool {
        self.bytes
            .get(self.pos..)
            .is_some_and(|rest| rest.starts_with(text.as_bytes()))
    }

    fn eat(&mut self, text: &str) -> bool {
        if self.starts_with(text) {
            self.bump(text.len());
            true
        } else {
            false
        }
    }

    /// The character at the cursor, which may be several bytes.
    fn peek_char(&self) -> Option<char> {
        self.src
            .get(self.pos..)
            .and_then(|rest| rest.chars().next())
    }

    fn offset(&self) -> u32 {
        self.base
            .saturating_add(u32::try_from(self.pos).unwrap_or(u32::MAX))
    }

    fn span_from(&self, start: u32) -> Span {
        Span {
            start,
            end: self.offset(),
        }
    }

    fn text(&self, start: usize, end: usize) -> String {
        self.src.get(start..end).unwrap_or_default().to_owned()
    }

    // -- budgets -------------------------------------------------------------

    fn enter(&mut self) -> Parsed<()> {
        self.depth = self.depth.saturating_add(1);
        if self.depth > self.limits.depth {
            return Err(ParseError::Budget(
                BudgetKey::Depth,
                u64::from(self.limits.depth),
            ));
        }
        Ok(())
    }

    fn leave(&mut self) {
        self.depth = self.depth.saturating_sub(1);
    }

    fn token(&mut self, bytes: usize) -> Parsed<()> {
        self.tokens = self.tokens.saturating_add(1);
        self.footprint = self
            .footprint
            .saturating_add(bytes)
            .saturating_add(NODE_BYTES);
        if self.tokens > self.limits.tokens {
            return Err(ParseError::Budget(
                BudgetKey::Tokens,
                u64::from(self.limits.tokens),
            ));
        }
        Ok(())
    }

    // -- errors --------------------------------------------------------------

    fn position(&self) -> Position {
        let local = u32::try_from(self.pos).unwrap_or(u32::MAX);
        let index = self.line_starts.partition_point(|start| *start <= local);
        let line_start = index
            .checked_sub(1)
            .and_then(|i| self.line_starts.get(i))
            .copied()
            .unwrap_or(0);
        Position {
            line: u32::try_from(index).unwrap_or(u32::MAX).max(1),
            column: local.saturating_sub(line_start).saturating_add(1),
            offset: self.offset(),
        }
    }

    /// A syntax error at the cursor; it is incomplete when the whole line ended there.
    fn error(&self, message: String, expected: &'static [&'static str]) -> ParseError {
        ParseError::Syntax(SyntaxError {
            at: self.position(),
            message,
            expected,
            incomplete: self.whole && self.at_end(),
        })
    }

    fn unexpected(&self, expected: &'static [&'static str]) -> ParseError {
        match self.token_text() {
            None => self.error("syntax error: unexpected end of file".to_owned(), expected),
            Some(token) if token == "\n" => self.error(
                "syntax error near unexpected token `newline'".to_owned(),
                expected,
            ),
            Some(token) => self.error(
                format!("syntax error near unexpected token `{token}'"),
                expected,
            ),
        }
    }

    /// A word bash reads only from the line it is on: the end of the text is its `newline`
    /// token, so the line is wrong as written and never incomplete.
    fn unexpected_on_this_line(&self, expected: &'static [&'static str]) -> ParseError {
        if !self.at_end() {
            return self.unexpected(expected);
        }
        ParseError::Syntax(SyntaxError {
            at: self.position(),
            message: "syntax error near unexpected token `newline'".to_owned(),
            expected,
            incomplete: false,
        })
    }

    fn eof_looking_for(&self, what: char) -> ParseError {
        let expected: &'static [&'static str] = match what {
            '\'' => &["'"],
            '"' => &["\""],
            '`' => &["`"],
            ')' => &[")"],
            ']' => &["]"],
            _ => &["}"],
        };
        self.error(
            format!("unexpected EOF while looking for matching `{what}'"),
            expected,
        )
    }

    /// The token at the cursor, as an error message names it.
    fn token_text(&self) -> Option<String> {
        let first = self.peek()?;
        for op in [
            "&&", "||", ";;&", ";;", ";&", "|&", "<<<", "<<-", "<<", ">>", "&>>", "&>", "<&", ">&",
            "<>", ">|",
        ] {
            if self.starts_with(op) {
                return Some(op.to_owned());
            }
        }
        if matches!(
            first,
            b';' | b'&' | b'|' | b'(' | b')' | b'<' | b'>' | b'\n'
        ) {
            return Some(char::from(first).to_string());
        }
        let mut end = self.pos;
        while let Some(byte) = self.bytes.get(end) {
            if is_meta(*byte) || matches!(byte, b' ' | b'\t') {
                break;
            }
            end = end.saturating_add(1);
        }
        Some(self.text(self.pos, end))
    }

    // -- blanks, comments, newlines -------------------------------------------

    /// Skip spaces, tabs, line continuations and a comment, but not a newline.
    fn skip_blanks(&mut self) {
        loop {
            match self.peek() {
                Some(b' ' | b'\t') => self.bump(1),
                Some(b'\\') if self.peek_at(1) == Some(b'\n') => self.bump(2),
                Some(b'#') => {
                    while let Some(byte) = self.peek() {
                        if byte == b'\n' {
                            break;
                        }
                        self.bump(1);
                    }
                }
                _ => return,
            }
        }
    }

    fn skip_blanks_and_newlines(&mut self) -> Parsed<()> {
        loop {
            self.skip_blanks();
            if self.peek() == Some(b'\n') {
                self.newline()?;
            } else {
                return Ok(());
            }
        }
    }

    /// Consume a newline, then read the bodies of the here-documents it ends.
    fn newline(&mut self) -> Parsed<()> {
        self.bump(1);
        if self.pending.is_empty() {
            return Ok(());
        }
        let pending = std::mem::take(&mut self.pending);
        for doc in pending {
            self.read_heredoc(&doc)?;
        }
        Ok(())
    }

    fn finish_heredocs(&mut self) -> Parsed<()> {
        let pending = std::mem::take(&mut self.pending);
        for doc in pending {
            self.read_heredoc(&doc)?;
        }
        Ok(())
    }

    fn read_heredoc(&mut self, doc: &PendingDoc) -> Parsed<()> {
        let body_start = self.offset();
        let mut body = String::new();
        let mut last_line = doc.line;
        let mut delimited = false;
        while !self.at_end() {
            last_line = self.position().line;
            let line_start = self.pos;
            let mut line_end = line_start;
            while let Some(byte) = self.bytes.get(line_end) {
                if *byte == b'\n' {
                    break;
                }
                line_end = line_end.saturating_add(1);
            }
            let mut line = self.text(line_start, line_end);
            if doc.strip_tabs {
                line = line.trim_start_matches('\t').to_owned();
            }
            self.pos = line_end;
            if self.peek() == Some(b'\n') {
                self.bump(1);
            }
            if line == doc.delimiter {
                delimited = true;
                break;
            }
            body.push_str(&line);
            body.push('\n');
        }
        self.token(body.len())?;
        let word = if doc.quoted {
            Word {
                parts: vec![WordPart::Literal(body)],
                span: self.span_from(body_start),
            }
        } else {
            let mut sub = Parser::new(&body, body_start, self.limits, self.depth);
            let parts = sub.read_inner(Inner::HereDoc, b"", false)?;
            self.absorb(&sub);
            if !sub.heredocs.is_empty() {
                return Err(ParseError::Refused(
                    self.position(),
                    "a here-document inside a here-document",
                    "a substitution in a here-document's body cannot hold a here-document of its own",
                ));
            }
            Word {
                parts,
                span: self.span_from(body_start),
            }
        };
        if let Some(slot) = self.heredocs.get_mut(doc.index) {
            slot.doc.body = word;
            if !delimited {
                slot.doc.missing_delimiter = Some(format!(
                    "line {last_line}: warning: here-document at line {} delimited by end-of-file (wanted `{}')",
                    doc.line, doc.delimiter
                ));
            }
        }
        Ok(())
    }

    fn absorb(&mut self, sub: &Parser<'_>) {
        self.tokens = self.tokens.saturating_add(sub.tokens);
        self.footprint = self.footprint.saturating_add(sub.footprint);
    }

    // -- lists ---------------------------------------------------------------

    fn parse_list(&mut self) -> Parsed<List> {
        self.enter()?;
        let mut items = Vec::new();
        loop {
            self.skip_blanks_and_newlines()?;
            if self.at_list_end() {
                break;
            }
            let and_or = self.parse_and_or()?;
            self.skip_blanks();
            let mut background = false;
            match self.peek() {
                Some(b';') if !self.starts_with(";;") && !self.starts_with(";&") => {
                    self.bump(1);
                    self.token(1)?;
                }
                Some(b'&') if !self.starts_with("&&") && !self.starts_with("&>") => {
                    self.bump(1);
                    self.token(1)?;
                    background = true;
                }
                Some(b'\n') => self.newline()?,
                _ => {
                    items.push(ListItem { and_or, background });
                    break;
                }
            }
            items.push(ListItem { and_or, background });
        }
        self.leave();
        Ok(List { items })
    }

    /// A list that must hold at least one command, as in `if`, `while` and `{`.
    fn parse_compound_list(&mut self) -> Parsed<List> {
        let list = self.parse_list()?;
        if list.items.is_empty() {
            return Err(self.unexpected(&["<command>"]));
        }
        Ok(list)
    }

    fn at_list_end(&self) -> bool {
        match self.peek() {
            None | Some(b')') => true,
            Some(b'}') if self.function_subs > 0 => true,
            Some(b';') => self.starts_with(";;") || self.starts_with(";&"),
            _ => ["then", "else", "elif", "fi", "do", "done", "esac", "}"]
                .iter()
                .any(|word| self.reserved(word)),
        }
    }

    /// Whether the reserved word `word` is at the cursor, followed by a delimiter.
    fn reserved(&self, word: &str) -> bool {
        if !self.starts_with(word) {
            return false;
        }
        match self.peek_at(word.len()) {
            None => true,
            Some(byte) => matches!(
                byte,
                b' ' | b'\t' | b'\n' | b';' | b'&' | b'|' | b'(' | b')' | b'<' | b'>'
            ),
        }
    }

    fn eat_reserved(&mut self, word: &str) -> Parsed<bool> {
        if self.reserved(word) {
            self.bump(word.len());
            self.token(word.len())?;
            Ok(true)
        } else {
            Ok(false)
        }
    }

    fn expect_reserved(&mut self, word: &'static str) -> Parsed<()> {
        self.skip_blanks_and_newlines()?;
        if self.eat_reserved(word)? {
            Ok(())
        } else {
            Err(self.unexpected(reserved_expected(word)))
        }
    }

    fn parse_and_or(&mut self) -> Parsed<AndOr> {
        self.enter()?;
        let first = self.parse_pipeline()?;
        let mut rest = Vec::new();
        loop {
            self.skip_blanks();
            let connector = if self.eat("&&") {
                Connector::And
            } else if self.eat("||") {
                Connector::Or
            } else {
                break;
            };
            self.token(2)?;
            self.skip_blanks_and_newlines()?;
            rest.push((connector, self.parse_pipeline()?));
        }
        self.leave();
        Ok(AndOr { first, rest })
    }

    fn parse_pipeline(&mut self) -> Parsed<Pipeline> {
        self.enter()?;
        let start = self.offset();
        let mut negated = false;
        let mut timed = None;
        loop {
            self.skip_blanks();
            if self.eat_reserved("!")? {
                negated = !negated;
            } else if self.eat_reserved("time")? {
                self.skip_blanks();
                let posix = self.reserved("-p");
                if posix {
                    self.bump(2);
                }
                timed = Some(posix);
            } else {
                break;
            }
        }
        let mut stages = Vec::new();
        loop {
            self.skip_blanks();
            if !stages.is_empty() && self.reserved("!") {
                return Err(self.unexpected(&["<command>"]));
            }
            let Some(command) = self.parse_command()? else {
                if stages.is_empty() && (negated || timed.is_some()) && self.at_pipeline_end() {
                    break;
                }
                return Err(self.unexpected(&["<command>"]));
            };
            self.skip_blanks();
            let mut stage = Stage {
                command,
                pipe_stderr: false,
            };
            if self.starts_with("|") && !self.starts_with("||") {
                stage.pipe_stderr = self.starts_with("|&");
                self.bump(if stage.pipe_stderr { 2 } else { 1 });
                self.token(1)?;
                stages.push(stage);
                if stages.len() >= self.limits.pipeline_stages as usize {
                    return Err(ParseError::Budget(
                        BudgetKey::PipelineStages,
                        u64::from(self.limits.pipeline_stages),
                    ));
                }
                self.skip_blanks_and_newlines()?;
                continue;
            }
            stages.push(stage);
            break;
        }
        self.leave();
        Ok(Pipeline {
            negated,
            timed,
            stages,
            span: self.span_from(start),
        })
    }

    fn at_pipeline_end(&self) -> bool {
        match self.peek() {
            None => true,
            Some(byte) => matches!(byte, b'\n' | b';' | b'&' | b')') || self.at_list_end(),
        }
    }
}

mod command;
mod helpers;
mod param;
mod word;

pub use helpers::is_name;
use helpers::*;
