//! Word expansion in bash's order: braces, then tilde, parameters,
//! arithmetic and command substitution from left to right, then field
//! splitting, then pathnames, then quote removal. Text keeps where it came
//! from until the end: quoted text is never split or globbed, literal text
//! is globbed but never split, and the result of an expansion is both.

use std::borrow::Cow;
use std::future::Future;
use std::pin::Pin;

use super::arith::{self, ArithFailure};
use super::exec::{Ctx, Flow, capture};
use super::pattern::{MatchOptions, PatChar, Pattern, has_glob};
use super::quote;
use super::shell::Shell;
use super::vars::{self, Value};
use super::{Entry, EntryKind, Reply};
use crate::syntax::ast::{DefaultKind, Param, ParamExp, ParamOp, ReplaceKind, Word, WordPart};
use crate::syntax::is_name;

/// Words a brace expansion may make from one word.
const BRACE_WORDS: usize = 1 << 20;
/// Entries one pathname expansion may visit.
const GLOB_VISITS: usize = 1 << 20;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Kind {
    /// From quotes or a backslash: never split, never a pattern.
    Quoted,
    /// Unquoted source text: a pattern, never split.
    Literal,
    /// The result of an unquoted expansion: split, and a pattern.
    Expanded,
}

#[derive(Clone, Debug)]
struct Piece {
    text: String,
    kind: Kind,
}

/// A field before splitting: its pieces, and whether a quote kept it even if empty.
#[derive(Clone, Debug, Default)]
struct Field {
    pieces: Vec<Piece>,
    keep: bool,
}

/// How a word is expanded.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Mode {
    /// Split and globbed: a command's arguments.
    Fields,
    /// One string, neither split nor globbed: assignments, `case` words, here-strings.
    Single,
    /// An assignment's value: also expands `~` after `:`.
    Assignment,
}

type Boxed<'b, T> = Pin<Box<dyn Future<Output = Result<T, Flow>> + 'b>>;

// ---------------------------------------------------------------------------
// Entry points
// ---------------------------------------------------------------------------

/// A word's fields, split and globbed.
pub async fn expand_fields(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    word: &Word,
) -> Result<Vec<String>, Flow> {
    let mut out = Vec::new();
    for parts in brace_expand(sh, word)? {
        let fields = expand_parts(ctx, sh, &parts, false, true).await?;
        for chars in split_fields(sh, fields) {
            if sh.options.noglob
                || !has_glob(&chars, sh.options.shopt("extglob"))
                || backslash_in_expansion(&chars)
            {
                out.push(chars.iter().map(|(c, _)| *c).collect());
                continue;
            }
            match glob(ctx, sh, &chars).await? {
                Some(paths) => out.extend(paths),
                None => {
                    if sh.options.shopt("failglob") {
                        let text: String = chars.iter().map(|(c, _)| *c).collect();
                        sh.error_text(&format!("bash: line {}: no match: {}\n", sh.lineno, text))
                            .await?;
                        // As any expansion error in bash, it ends the rest of the line, not just the command.
                        return Err(Flow::Discard(1));
                    }
                    if !sh.options.shopt("nullglob") {
                        out.push(chars.iter().map(|(c, _)| *c).collect());
                    }
                }
            }
        }
    }
    Ok(out)
}

/// Every word's fields, in order.
pub async fn expand_words(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    words: &[Word],
) -> Result<Vec<String>, Flow> {
    let mut out = Vec::new();
    for word in words {
        out.extend(expand_fields(ctx, sh, word).await?);
    }
    Ok(out)
}

/// A word as one string, with no splitting and no globbing.
pub async fn expand_single(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    word: &Word,
    mode: Mode,
) -> Result<String, Flow> {
    let saved = std::mem::replace(&mut sh.exec.single_word, true);
    // An assignment's tildes are found after expansion, at its start and after each colon.
    let tilde = mode != Mode::Fields && mode != Mode::Assignment;
    let fields = expand_parts(ctx, sh, &word.parts, false, tilde).await;
    sh.exec.single_word = saved;
    let mut fields = fields?;
    if mode == Mode::Assignment {
        assignment_tildes(sh, &mut fields);
    }
    Ok(join_fields(sh, &fields))
}

/// A word as a pattern: its characters and whether each was quoted.
pub async fn expand_pattern(
    ctx: &Ctx<'_>,
    sh: &mut Shell,
    word: &Word,
) -> Result<Vec<PatChar>, Flow> {
    let fields = expand_parts(ctx, sh, &word.parts, false, true).await?;
    let mut chars = Vec::new();
    for (index, field) in fields.iter().enumerate() {
        if index > 0 {
            chars.push((' ', true));
        }
        for piece in &field.pieces {
            let quoted = piece.kind == Kind::Quoted;
            chars.extend(piece.text.chars().map(|c| (c, quoted)));
        }
    }
    Ok(chars)
}

/// A pattern word compiled, honouring `extglob`.
pub async fn compile_pattern(ctx: &Ctx<'_>, sh: &mut Shell, word: &Word) -> Result<Pattern, Flow> {
    let chars = expand_pattern(ctx, sh, word).await?;
    Ok(Pattern::compile(&chars, sh.options.shopt("extglob")))
}

/// Fields of a word that becomes one string: they join with spaces, as `"$@"` does there.
fn join_fields(_sh: &Shell, fields: &[Field]) -> String {
    let texts: Vec<String> = fields
        .iter()
        .map(|f| f.pieces.iter().map(|p| p.text.as_str()).collect())
        .collect();
    texts.join(" ")
}

fn backslash_in_expansion(chars: &[PatChar]) -> bool {
    let _ = chars;
    false
}

// ---------------------------------------------------------------------------
// Brace expansion
// ---------------------------------------------------------------------------

#[derive(Clone)]
enum Token<'a> {
    Char(char),
    Part(&'a WordPart),
}

/// The words a brace expansion makes, as part lists.
fn brace_expand<'w>(sh: &Shell, word: &'w Word) -> Result<Vec<Cow<'w, [WordPart]>>, Flow> {
    let has_brace = word
        .parts
        .iter()
        .any(|part| matches!(part, WordPart::Literal(text) if text.contains('{')));
    if !sh.options.braceexpand || !has_brace {
        return Ok(vec![Cow::Borrowed(word.parts.as_slice())]);
    }
    let mut tokens = Vec::new();
    for part in &word.parts {
        match part {
            WordPart::Literal(text) => tokens.extend(text.chars().map(Token::Char)),
            other => tokens.push(Token::Part(other)),
        }
    }
    let mut words = Vec::new();
    expand_braces(&tokens, &mut words, 0)?;
    if let [only] = words.as_slice()
        && same_tokens(only, &tokens)
    {
        return Ok(vec![Cow::Borrowed(word.parts.as_slice())]);
    }
    Ok(words
        .into_iter()
        .map(|tokens| {
            let mut parts = Vec::new();
            let mut literal = String::new();
            for token in tokens {
                match token {
                    Token::Char(c) => literal.push(c),
                    Token::Part(part) => {
                        if !literal.is_empty() {
                            parts.push(WordPart::Literal(std::mem::take(&mut literal)));
                        }
                        parts.push(part.clone());
                    }
                }
            }
            if !literal.is_empty() {
                parts.push(WordPart::Literal(literal));
            }
            Cow::Owned(parts)
        })
        .collect())
}

fn expand_braces<'a>(
    tokens: &[Token<'a>],
    out: &mut Vec<Vec<Token<'a>>>,
    depth: u32,
) -> Result<(), Flow> {
    if depth > 64 {
        out.push(tokens.to_vec());
        return Ok(());
    }
    // Find the first `{` with a matching `}` holding a top-level comma or a sequence.
    let mut start = 0;
    while start < tokens.len() {
        if !matches!(tokens.get(start), Some(Token::Char('{'))) || is_dollar_brace(tokens, start) {
            start = start.saturating_add(1);
            continue;
        }
        let mut level = 0u32;
        let mut commas = Vec::new();
        let mut close = None;
        for (index, token) in tokens.iter().enumerate().skip(start) {
            match token {
                Token::Char('{') => level = level.saturating_add(1),
                Token::Char('}') => {
                    level = level.saturating_sub(1);
                    if level == 0 {
                        close = Some(index);
                        break;
                    }
                }
                Token::Char(',') if level == 1 => commas.push(index),
                _ => {}
            }
        }
        let Some(close) = close else {
            start = start.saturating_add(1);
            continue;
        };
        let prefix = tokens.get(..start).unwrap_or_default();
        let suffix = tokens.get(close.saturating_add(1)..).unwrap_or_default();
        let inner = tokens
            .get(start.saturating_add(1)..close)
            .unwrap_or_default();
        let alternatives: Vec<Vec<Token<'a>>> = if commas.is_empty() {
            match sequence(inner)? {
                Some(items) => items
                    .into_iter()
                    .map(|text| text.chars().map(Token::Char).collect())
                    .collect(),
                None => {
                    start = start.saturating_add(1);
                    continue;
                }
            }
        } else {
            let mut pieces = Vec::new();
            let mut from = start.saturating_add(1);
            for comma in commas.iter().copied().chain(std::iter::once(close)) {
                pieces.push(tokens.get(from..comma).unwrap_or_default().to_vec());
                from = comma.saturating_add(1);
            }
            pieces
        };
        for alternative in alternatives {
            let mut combined = prefix.to_vec();
            combined.extend(alternative);
            combined.extend_from_slice(suffix);
            // The rest of the word, alternative included, may hold more braces.
            let before = out.len();
            expand_braces(&combined, out, depth.saturating_add(1))?;
            if out.len() > BRACE_WORDS || before > BRACE_WORDS {
                return Err(Flow::Fatal(super::Fatal::Budget(
                    super::BudgetKey::BraceWords,
                    BRACE_WORDS as u64,
                )));
            }
        }
        return Ok(());
    }
    out.push(tokens.to_vec());
    Ok(())
}

/// Whether brace expansion left a word as it was: `{5..5}` makes one word, but a new one.
fn same_tokens(a: &[Token<'_>], b: &[Token<'_>]) -> bool {
    a.len() == b.len()
        && a.iter().zip(b).all(|pair| match pair {
            (Token::Char(x), Token::Char(y)) => x == y,
            (Token::Part(x), Token::Part(y)) => std::ptr::eq(*x, *y),
            _ => false,
        })
}

fn is_dollar_brace(tokens: &[Token<'_>], index: usize) -> bool {
    index > 0 && matches!(tokens.get(index.saturating_sub(1)), Some(Token::Char('$')))
}

/// The items of `{a..b}` or `{a..b..step}`, or `None` when the text is no sequence.
fn sequence(inner: &[Token<'_>]) -> Result<Option<Vec<String>>, Flow> {
    let count = sequence_count(inner);
    if count.is_some_and(|count| count > BRACE_WORDS as u64) {
        return Err(Flow::Fatal(super::Fatal::Budget(
            super::BudgetKey::BraceWords,
            BRACE_WORDS as u64,
        )));
    }
    Ok(sequence_items(inner))
}

/// How many items a sequence would make, counted before any is built.
fn sequence_count(inner: &[Token<'_>]) -> Option<u64> {
    let text: String = inner
        .iter()
        .map(|token| match token {
            Token::Char(c) => Some(*c),
            Token::Part(_) => None,
        })
        .collect::<Option<String>>()?;
    let pieces: Vec<&str> = text.split("..").collect();
    let (from, to, step) = match pieces.as_slice() {
        [from, to] => (*from, *to, "1"),
        [from, to, step] => (*from, *to, *step),
        _ => return None,
    };
    let a: i64 = from.parse().ok()?;
    let b: i64 = to.parse().ok()?;
    let step: i64 = step.parse().ok()?;
    let step = step.unsigned_abs().max(1);
    a.abs_diff(b).checked_div(step)
}

fn sequence_items(inner: &[Token<'_>]) -> Option<Vec<String>> {
    let text: String = inner
        .iter()
        .map(|token| match token {
            Token::Char(c) => Some(*c),
            Token::Part(_) => None,
        })
        .collect::<Option<String>>()?;
    let pieces: Vec<&str> = text.split("..").collect();
    let (from, to, step) = match pieces.as_slice() {
        [from, to] => (*from, *to, None),
        [from, to, step] => (*from, *to, Some(*step)),
        _ => return None,
    };
    let step: i64 = match step {
        Some(step) => step.parse().ok()?,
        None => 1,
    };
    let step = if step == 0 { 1 } else { step.checked_abs()? };
    if let (Ok(a), Ok(b)) = (from.parse::<i64>(), to.parse::<i64>()) {
        let width = |s: &str| {
            let digits = s.trim_start_matches('-');
            if digits.len() > 1 && digits.starts_with('0') {
                s.len()
            } else {
                0
            }
        };
        let pad = width(from).max(width(to));
        let mut items = Vec::new();
        let mut value = a;
        loop {
            items.push(if pad > 0 {
                pad_number(value, pad)
            } else {
                value.to_string()
            });
            if value == b {
                break;
            }
            let next = if a <= b {
                value.checked_add(step)?
            } else {
                value.checked_sub(step)?
            };
            if (a <= b && next > b) || (a > b && next < b) {
                break;
            }
            value = next;
        }
        return Some(items);
    }
    let (Some(a), Some(b)) = (single_char(from), single_char(to)) else {
        return None;
    };
    let (a, b) = (u32::from(a), u32::from(b));
    let step = u32::try_from(step).ok()?;
    let mut items = Vec::new();
    let mut value = a;
    loop {
        if let Some(ch) = char::from_u32(value) {
            items.push(if ch == '\\' {
                String::new()
            } else {
                ch.to_string()
            });
        }
        if value == b {
            break;
        }
        let next = if a <= b {
            value.checked_add(step)?
        } else {
            value.checked_sub(step)?
        };
        if (a <= b && next > b) || (a > b && next < b) {
            break;
        }
        value = next;
    }
    Some(items)
}

fn single_char(text: &str) -> Option<char> {
    let mut chars = text.chars();
    let first = chars.next()?;
    (chars.next().is_none() && first.is_ascii_alphabetic()).then_some(first)
}

/// `value` zero-padded to `width` characters, the sign inside the width. Written here, since the
/// formatter refuses a width past 65,535.
fn pad_number(value: i64, width: usize) -> String {
    let digits = value.unsigned_abs().to_string();
    let sign = if value < 0 { "-" } else { "" };
    let zeros = width
        .saturating_sub(sign.len())
        .saturating_sub(digits.len());
    format!("{sign}{}{digits}", "0".repeat(zeros))
}

// ---------------------------------------------------------------------------
// Parts to fields
// ---------------------------------------------------------------------------

struct Builder {
    fields: Vec<Field>,
}

impl Builder {
    fn new() -> Builder {
        Builder {
            fields: vec![Field::default()],
        }
    }

    fn push(&mut self, text: String, kind: Kind) {
        if let Some(field) = self.fields.last_mut() {
            if kind == Kind::Quoted {
                field.keep = true;
            }
            if !text.is_empty() {
                field.pieces.push(Piece { text, kind });
            }
        }
    }

    /// Start a new field: the boundary between two elements of `"$@"`.
    fn split(&mut self) {
        self.fields.push(Field::default());
    }
}

/// Expand parts. `quoted` is whether they sit inside double quotes.
fn expand_parts<'p, 'b>(
    ctx: &'b Ctx<'_>,
    sh: &'b mut Shell,
    parts: &'p [WordPart],
    quoted: bool,
    tilde: bool,
) -> Boxed<'b, Vec<Field>>
where
    'p: 'b,
{
    Box::pin(async move {
        let mut out = Builder::new();
        for (index, part) in parts.iter().enumerate() {
            match part {
                WordPart::Literal(text)
                    if sh.exec.literal_splits
                        && !quoted
                        && !(index == 0 && text.starts_with('~')) =>
                {
                    out.push(text.clone(), Kind::Expanded);
                }
                WordPart::Literal(text) => {
                    if quoted {
                        out.push(text.clone(), Kind::Quoted);
                    } else if index == 0 && tilde && text.starts_with('~') {
                        let (expanded, rest) = tilde_prefix(sh, text, parts.get(1));
                        match expanded {
                            Some(home) => {
                                out.push(home, Kind::Quoted);
                                out.push(rest, Kind::Literal);
                            }
                            None => out.push(text.clone(), Kind::Literal),
                        }
                    } else if index == 0 && tilde && !quoted && assignment_like(text) {
                        let (head, value) = text.split_once('=').unwrap_or((text, ""));
                        out.push(format!("{head}="), Kind::Literal);
                        if value.starts_with('~') {
                            let (expanded, rest) = tilde_prefix(sh, value, parts.get(1));
                            match expanded {
                                Some(home) => {
                                    out.push(home, Kind::Quoted);
                                    out.push(rest, Kind::Literal);
                                }
                                None => out.push(value.to_owned(), Kind::Literal),
                            }
                        } else {
                            out.push(value.to_owned(), Kind::Literal);
                        }
                    } else {
                        out.push(text.clone(), Kind::Literal);
                    }
                }
                WordPart::Escaped(ch) => out.push(ch.to_string(), Kind::Quoted),
                WordPart::Single(text) | WordPart::AnsiC(text) => {
                    out.push(text.clone(), Kind::Quoted)
                }
                WordPart::Double(inner) => {
                    let saved = std::mem::replace(&mut sh.exec.literal_splits, false);
                    let fields = expand_parts(ctx, sh, inner, true, false).await;
                    sh.exec.literal_splits = saved;
                    let fields = fields?;
                    merge(&mut out, fields);
                    if let Some(field) = out.fields.last_mut() {
                        field.keep = field.keep || !inner_has_at(inner);
                    }
                }
                WordPart::Param(expansion) => {
                    let fields = expand_param(ctx, sh, expansion, quoted).await?;
                    merge(&mut out, fields);
                }
                WordPart::CommandSub(list, _) => {
                    let text = capture(ctx, sh, list).await?;
                    out.push(text, if quoted { Kind::Quoted } else { Kind::Expanded });
                }
                WordPart::Arith(word, _) => {
                    let text = expand_single(ctx, sh, word, Mode::Single).await?;
                    let value = eval_arith(ctx, sh, &text).await?;
                    out.push(
                        value.to_string(),
                        if quoted { Kind::Quoted } else { Kind::Expanded },
                    );
                }
                WordPart::ProcessSub(input, list, _) => {
                    let path = super::exec::process_sub(ctx, sh, *input, list).await?;
                    out.push(path, if quoted { Kind::Quoted } else { Kind::Expanded });
                }
                WordPart::FunctionSub(value, list, _) => {
                    let text = super::exec::function_sub(ctx, sh, *value, list).await?;
                    out.push(text, if quoted { Kind::Quoted } else { Kind::Expanded });
                }
            }
        }
        Ok(out.fields)
    })
}

fn inner_has_at(parts: &[WordPart]) -> bool {
    parts.iter().any(|part| match part {
        WordPart::Param(expansion) => is_at_list(expansion),
        _ => false,
    })
}

fn is_at_list(expansion: &ParamExp) -> bool {
    if !matches!(
        expansion.op,
        ParamOp::Plain
            | ParamOp::RemovePrefix { .. }
            | ParamOp::RemoveSuffix { .. }
            | ParamOp::Replace { .. }
            | ParamOp::Case { .. }
            | ParamOp::Substring { .. }
            | ParamOp::Transform(_)
            | ParamOp::Keys(true)
            | ParamOp::PrefixNames(true)
    ) {
        return false;
    }
    match &expansion.param {
        Param::Special('@') => true,
        Param::Element(_, sub) => sub.as_literal() == Some("@"),
        Param::Named(_) => matches!(
            expansion.op,
            ParamOp::Keys(true) | ParamOp::PrefixNames(true)
        ),
        _ => false,
    }
}

/// Append `fields` to `out`: the first joins the open field, the rest start new ones.
fn merge(out: &mut Builder, fields: Vec<Field>) {
    let mut first = true;
    for field in fields {
        if !first {
            out.split();
        }
        first = false;
        if let Some(open) = out.fields.last_mut() {
            open.keep = open.keep || field.keep;
            open.pieces.extend(field.pieces);
        }
    }
}

fn assignment_like(text: &str) -> bool {
    match text.split_once('=') {
        Some((name, _)) => is_name(name),
        None => false,
    }
}

/// `~`, `~/x`, `~+`, `~-` at the start of `text`: the expansion and the rest.
fn tilde_prefix(sh: &Shell, text: &str, next: Option<&WordPart>) -> (Option<String>, String) {
    let body = text.get(1..).unwrap_or_default();
    let (name, rest) = match body.find(['/', ':']) {
        Some(at) => (
            body.get(..at).unwrap_or_default(),
            body.get(at..).unwrap_or_default(),
        ),
        None => {
            // A quoted or expanded part before the first slash leaves the tilde as it is.
            if next.is_some() {
                return (None, text.to_owned());
            }
            (body, "")
        }
    };
    let expanded = match name {
        "" => sh.get_var("HOME"),
        "+" => sh.get_var("PWD"),
        "-" => sh.get_var("OLDPWD"),
        user if Some(user.to_owned()) == sh.get_var("USER") => sh.get_var("HOME"),
        "root" => Some("/root".to_owned()),
        _ => None,
    };
    (expanded, rest.to_owned())
}

/// In an assignment, `~` after each unquoted `:` expands too.
fn assignment_tildes(sh: &Shell, fields: &mut [Field]) {
    for field in fields {
        let mut out = Vec::new();
        let count = field.pieces.len();
        for (index, piece) in field.pieces.iter().enumerate() {
            if piece.kind != Kind::Literal {
                out.push(piece.clone());
                continue;
            }
            let mut text = String::new();
            let segments: Vec<&str> = piece.text.split(':').collect();
            let last = segments.len().saturating_sub(1);
            for (n, segment) in segments.iter().enumerate() {
                if n > 0 {
                    text.push(':');
                }
                let first_of_value = index == 0 && n == 0;
                // A prefix running on into a quoted or expanded piece is no tilde prefix.
                let runs_on =
                    n == last && index.saturating_add(1) < count && !segment.contains('/');
                if (n > 0 || first_of_value) && segment.starts_with('~') && !runs_on {
                    let (expanded, rest) = tilde_prefix(sh, segment, None);
                    match expanded {
                        Some(home) => {
                            text.push_str(&home);
                            text.push_str(&rest);
                        }
                        None => text.push_str(segment),
                    }
                } else {
                    text.push_str(segment);
                }
            }
            out.push(Piece {
                text,
                kind: Kind::Literal,
            });
        }
        field.pieces = out;
    }
}

// ---------------------------------------------------------------------------
// Field splitting
// ---------------------------------------------------------------------------

fn split_fields(sh: &Shell, fields: Vec<Field>) -> Vec<Vec<PatChar>> {
    let ifs = sh.ifs().unwrap_or_default();
    let ifs_unset = sh.vars.get("IFS").is_none();
    let ifs = if ifs_unset { " \t\n".to_owned() } else { ifs };
    let mut out = Vec::new();
    for field in fields {
        let mut current: Vec<PatChar> = Vec::new();
        let mut nonempty = field.keep;
        let mut after_space = false;
        for piece in &field.pieces {
            let quoted = piece.kind == Kind::Quoted;
            if piece.kind != Kind::Expanded || ifs.is_empty() {
                current.extend(piece.text.chars().map(|c| (c, quoted)));
                // An empty unquoted expansion makes no field, even where nothing splits.
                nonempty = nonempty || quoted || !piece.text.is_empty();
                after_space = false;
                continue;
            }
            for ch in piece.text.chars() {
                if !ifs.contains(ch) {
                    current.push((ch, false));
                    nonempty = true;
                    after_space = false;
                    continue;
                }
                if is_ifs_space(ch) {
                    if nonempty {
                        out.push(std::mem::take(&mut current));
                        nonempty = false;
                        after_space = true;
                    }
                } else if after_space && current.is_empty() && !nonempty {
                    after_space = false;
                } else {
                    out.push(std::mem::take(&mut current));
                    nonempty = false;
                    after_space = false;
                }
            }
        }
        if nonempty {
            out.push(current);
        }
    }
    out
}

/// IFS whitespace: bash counts every character `isspace` does, vertical tab and form feed too.
fn is_ifs_space(ch: char) -> bool {
    matches!(ch, ' ' | '\t' | '\n' | '\u{b}' | '\u{c}' | '\r')
}

/// Split `text` as `read` does: into at most `max` fields, the last taking the rest.
pub fn split_read(text: &str, ifs: &str, max: usize) -> Vec<String> {
    let chars: Vec<char> = text.chars().collect();
    let mut fields = Vec::new();
    let mut index = 0usize;
    let len = chars.len();
    let is_ifs = |c: char| ifs.contains(c);
    let is_space = |c: char| ifs.contains(c) && is_ifs_space(c);
    while index < len && chars.get(index).is_some_and(|c| is_space(*c)) {
        index = index.saturating_add(1);
    }
    while index < len {
        if max > 0 && fields.len().saturating_add(1) == max {
            let mut rest: String = chars.get(index..).unwrap_or_default().iter().collect();
            // Trailing IFS whitespace goes; a trailing non-space delimiter goes too
            // when it ends the only field left.
            let trimmed: String = rest.trim_end_matches(|c: char| is_space(c)).to_owned();
            rest = trimmed;
            let mut tail: Vec<char> = rest.chars().collect();
            if let Some(last) = tail.last().copied()
                && is_ifs(last)
                && !is_space(last)
            {
                let mut body = tail.clone();
                body.pop();
                while body.last().is_some_and(|c| is_space(*c)) {
                    body.pop();
                }
                if !body.iter().any(|c| is_ifs(*c)) {
                    tail = body;
                }
            }
            fields.push(tail.into_iter().collect());
            return fields;
        }
        let mut field = String::new();
        while index < len {
            let Some(&ch) = chars.get(index) else { break };
            if is_ifs(ch) {
                break;
            }
            field.push(ch);
            index = index.saturating_add(1);
        }
        fields.push(field);
        // Skip one delimiter: spaces around at most one non-space IFS character.
        while index < len && chars.get(index).is_some_and(|c| is_space(*c)) {
            index = index.saturating_add(1);
        }
        if index < len
            && chars
                .get(index)
                .is_some_and(|c| is_ifs(*c) && !is_space(*c))
        {
            index = index.saturating_add(1);
            while index < len && chars.get(index).is_some_and(|c| is_space(*c)) {
                index = index.saturating_add(1);
            }
        }
    }
    fields
}

// ---------------------------------------------------------------------------
// Arithmetic
// ---------------------------------------------------------------------------

/// Evaluate arithmetic text; an error ends the rest of the line, as bash does.
pub async fn eval_arith(ctx: &Ctx<'_>, sh: &mut Shell, text: &str) -> Result<i64, Flow> {
    let _ = ctx;
    match arith::evaluate(sh, text) {
        Ok(value) => Ok(value),
        Err(ArithFailure::Error(message)) => {
            sh.error_text(&format!("bash: line {}: {}\n", sh.lineno, message))
                .await?;
            Err(Flow::Discard(1))
        }
        Err(ArithFailure::Unbound(message)) => {
            sh.error_text(&format!("bash: line {}: {}\n", sh.lineno, message))
                .await?;
            Err(Flow::ExpansionExit)
        }
        Err(ArithFailure::Flow(flow)) => Err(flow),
    }
}

mod glob;
mod ops;
mod param;

use glob::glob;
pub use param::array_values;
use param::expand_param;
