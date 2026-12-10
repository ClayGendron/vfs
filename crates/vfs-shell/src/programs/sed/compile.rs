use super::helpers::*;
use super::*;

// ---------------------------------------------------------------------------
// The compiled script
// ---------------------------------------------------------------------------

pub(super) struct Program {
    pub(super) cmds: Vec<Cmd>,
    pub(super) regexes: Vec<Regex>,
    /// Targets of `r` and `R`.
    pub(super) reads: Vec<String>,
    /// Targets of `w`, `W` and the `s` command's `w` flag, each opened once.
    pub(super) writes: Vec<String>,
    /// Whether the script starts with `#n`.
    pub(super) quiet: bool,
}

pub(super) struct Cmd {
    pub(super) first: Option<Addr>,
    pub(super) second: Option<Addr>,
    pub(super) negate: bool,
    pub(super) kind: Kind,
}

/// An address; `Plus` and `Multiple` end a range only, `Step` starts one only.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Addr {
    Line(usize),
    Step(usize, usize),
    Last,
    /// A regex by index, `None` being the last one used.
    Match(Option<usize>),
    Plus(usize),
    Multiple(usize),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Jump {
    Always,
    IfReplaced,
    UnlessReplaced,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Sink {
    Stdout,
    Stderr,
    File(usize),
}

pub(super) enum Kind {
    /// `{`, holding the index of its `}`.
    Block(usize),
    EndBlock,
    Nop,
    Label,
    Jump(Jump, String, usize),
    LineNumber,
    Append(String),
    Insert(String),
    Change(String),
    Delete,
    DeleteFirst,
    FileName,
    Get,
    GetAppend,
    Hold,
    HoldAppend,
    Exchange,
    List(Option<usize>),
    Next,
    NextAppend,
    Print,
    PrintFirst,
    Quit(i32),
    QuitSilent(i32),
    ReadFile(String),
    ReadLine(String),
    Substitute(Box<Subst>),
    Translate(Vec<(char, char)>),
    Write(Sink),
    WriteFirst(Sink),
    Zap,
}

pub(super) struct Subst {
    pub(super) regex: Option<usize>,
    pub(super) replacement: Vec<Part>,
    pub(super) global: bool,
    pub(super) occurrence: usize,
    pub(super) print: bool,
    pub(super) write: Option<Sink>,
}

/// A piece of an `s` replacement.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(super) enum Part {
    Text(String),
    Group(usize),
    Case(CaseOp),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum CaseOp {
    Lower,
    Upper,
    LowerNext,
    UpperNext,
    End,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Case {
    Lower,
    Upper,
}

/// Where a stretch of the joined script came from, for error messages.
pub(super) enum Origin {
    Expr(usize),
    File(String),
}

pub(super) struct Chunk {
    pub(super) start: usize,
    pub(super) len: usize,
    pub(super) origin: Origin,
}

pub(super) struct Parser<'a> {
    pub(super) text: &'a [char],
    pub(super) pos: usize,
    pub(super) chunks: &'a [Chunk],
    pub(super) extended: bool,
    pub(super) sandbox: bool,
    pub(super) program: Program,
    /// The indices of the `{` commands not yet closed.
    pub(super) open: Vec<usize>,
    /// Each `:` label and the index of its command.
    pub(super) labels: Vec<(String, usize)>,
}

impl Parser<'_> {
    pub(super) fn program(mut self) -> Result<Program, SedOutput> {
        if self.text.first() == Some(&'#') && self.text.get(1) == Some(&'n') {
            self.program.quiet = true;
        }
        loop {
            while self.peek().is_some_and(|c| c == ';' || c.is_whitespace()) {
                self.bump();
            }
            match self.peek() {
                None => break,
                Some('#') => self.skip_line(),
                Some(_) => self.command().map_err(|message| failure(&message, 1))?,
            }
        }
        if !self.open.is_empty() {
            return Err(failure(&self.error_at(0, "unmatched `{'"), 1));
        }
        self.resolve().map_err(|message| failure(&message, 4))?;
        Ok(self.program)
    }

    fn command(&mut self) -> Result<(), String> {
        let first = self.address(false)?;
        let mut second = None;
        if first.is_some() {
            self.skip_blanks();
            if self.peek() == Some(',') {
                self.bump();
                self.skip_blanks();
                second = self.address(true)?;
                if second.is_none() {
                    let read = self.pos.saturating_add(1);
                    return Err(self.error_at(read, "unexpected `,'"));
                }
            }
        }
        self.skip_blanks();
        let zero = matches!(first, Some(Addr::Line(0) | Addr::Step(0, 0)));
        if zero && !matches!(second, Some(Addr::Match(_))) {
            // GNU has read the character after the address when it refuses.
            let read = self.pos.saturating_add(1);
            return Err(self.error_at(read, "invalid usage of line address 0"));
        }
        let mut negate = false;
        if self.peek() == Some('!') {
            self.bump();
            negate = true;
            self.skip_blanks();
            if self.peek() == Some('!') {
                self.bump();
                return Err(self.error("multiple `!'s"));
            }
        }
        let addressed = first.is_some();
        let kind = match self.next() {
            None | Some('\n' | ';') => return Err(self.error("missing command")),
            Some('{') => {
                self.open.push(self.program.cmds.len());
                Kind::Block(usize::MAX)
            }
            Some('}') => {
                if addressed {
                    return Err(self.error("} doesn't want any addresses"));
                }
                let Some(open) = self.open.pop() else {
                    return Err(self.error("unexpected `}'"));
                };
                let here = self.program.cmds.len();
                if let Some(cmd) = self.program.cmds.get_mut(open) {
                    cmd.kind = Kind::Block(here);
                }
                self.end_of_command(EXTRA_CHARACTERS)?;
                Kind::EndBlock
            }
            Some('#') => return Err(self.error("comments don't accept any addresses")),
            Some(':') => {
                if addressed {
                    return Err(self.error(": doesn't want any addresses"));
                }
                let label = self.label();
                if label.is_empty() {
                    return Err(self.error("\":\" lacks a label"));
                }
                self.end_of_command(EXTRA_CHARACTERS)?;
                self.labels.push((label, self.program.cmds.len()));
                Kind::Label
            }
            Some(letter @ ('a' | 'i' | 'c')) => {
                let text = self.text_argument()?;
                match letter {
                    'a' => Kind::Append(text),
                    'i' => Kind::Insert(text),
                    _ => Kind::Change(text),
                }
            }
            Some(letter @ ('b' | 't' | 'T')) => {
                let label = self.label();
                self.end_of_command(EXTRA_CHARACTERS)?;
                let when = match letter {
                    'b' => Jump::Always,
                    't' => Jump::IfReplaced,
                    _ => Jump::UnlessReplaced,
                };
                Kind::Jump(when, label, usize::MAX)
            }
            Some(letter @ ('l' | 'q' | 'Q')) => {
                if letter != 'l' && second.is_some() {
                    return Err(self.error("command only uses one address"));
                }
                self.skip_blanks();
                let number = self.number();
                self.end_of_command(EXTRA_CHARACTERS)?;
                let code = number.and_then(|n| i32::try_from(n).ok()).unwrap_or(0);
                match letter {
                    'l' => Kind::List(number),
                    'q' => Kind::Quit(code),
                    _ => Kind::QuitSilent(code),
                }
            }
            Some(letter @ ('r' | 'R' | 'w' | 'W')) => {
                self.unsandboxed()?;
                let name = self.filename()?;
                match letter {
                    'r' | 'R' => {
                        if !self.program.reads.contains(&name) {
                            self.program.reads.push(name.clone());
                        }
                        if letter == 'r' {
                            Kind::ReadFile(name)
                        } else {
                            Kind::ReadLine(name)
                        }
                    }
                    'w' => Kind::Write(self.sink(name)),
                    _ => Kind::WriteFirst(self.sink(name)),
                }
            }
            Some('s') => self.substitute()?,
            Some('y') => self.transliterate()?,
            Some('v') => {
                self.label();
                self.end_of_command(EXTRA_CHARACTERS)?;
                Kind::Nop
            }
            Some('e') => {
                self.unsandboxed()?;
                return Err(self.error("the `e' command is not supported"));
            }
            Some(letter) => {
                let kind = match letter {
                    '=' => Kind::LineNumber,
                    'd' => Kind::Delete,
                    'D' => Kind::DeleteFirst,
                    'F' => Kind::FileName,
                    'g' => Kind::Get,
                    'G' => Kind::GetAppend,
                    'h' => Kind::Hold,
                    'H' => Kind::HoldAppend,
                    'x' => Kind::Exchange,
                    'n' => Kind::Next,
                    'N' => Kind::NextAppend,
                    'p' => Kind::Print,
                    'P' => Kind::PrintFirst,
                    'z' => Kind::Zap,
                    other => return Err(self.error(&format!("unknown command: `{other}'"))),
                };
                self.end_of_command(EXTRA_CHARACTERS)?;
                kind
            }
        };
        self.program.cmds.push(Cmd {
            first,
            second,
            negate,
            kind,
        });
        Ok(())
    }

    fn address(&mut self, second: bool) -> Result<Option<Addr>, String> {
        let Some(ch) = self.peek() else {
            return Ok(None);
        };
        let addr = match ch {
            '0'..='9' => {
                let number = self.number().unwrap_or(0);
                if !second && self.peek() == Some('~') {
                    self.bump();
                    Addr::Step(number, self.number().unwrap_or(0))
                } else {
                    Addr::Line(number)
                }
            }
            '+' | '~' if second => {
                self.bump();
                let Some(number) = self.number() else {
                    return Err(self.error("expected newer version of sed"));
                };
                if ch == '+' {
                    Addr::Plus(number)
                } else {
                    Addr::Multiple(number)
                }
            }
            '$' => {
                self.bump();
                Addr::Last
            }
            '/' | '\\' => {
                self.bump();
                let delim = if ch == '\\' {
                    match self.next() {
                        Some(delim) if delim != '\n' && delim != '\\' => delim,
                        _ => return Err(self.error("unterminated address regex")),
                    }
                } else {
                    '/'
                };
                let Some(pattern) = self.delimited(delim, true) else {
                    return Err(self.error("unterminated address regex"));
                };
                let mut nocase = false;
                loop {
                    match self.peek() {
                        Some('I') => {
                            self.bump();
                            nocase = true;
                        }
                        Some('M') => {
                            self.bump();
                            return Err(self.error("the `M' modifier is not supported"));
                        }
                        _ => break,
                    }
                }
                Addr::Match(self.regex(&pattern, nocase)?)
            }
            _ => return Ok(None),
        };
        Ok(Some(addr))
    }

    /// Compile a regex, `None` for the empty one that reuses the last.
    fn regex(&mut self, pattern: &str, nocase: bool) -> Result<Option<usize>, String> {
        if pattern.is_empty() {
            return Ok(None);
        }
        let ere = translate_regex(pattern, self.extended).map_err(|e| self.error(&e))?;
        let regex = Regex::new(&ere, nocase).map_err(|e| self.error(&capitalize(&e)))?;
        self.program.regexes.push(regex);
        Ok(Some(self.program.regexes.len().saturating_sub(1)))
    }

    fn substitute(&mut self) -> Result<Kind, String> {
        const UNTERMINATED: &str = "unterminated `s' command";
        let delim = match self.next() {
            Some(delim) if delim != '\n' && delim != '\\' => delim,
            _ => return Err(self.error(UNTERMINATED)),
        };
        let Some(pattern) = self.delimited(delim, true) else {
            return Err(self.error(UNTERMINATED));
        };
        let Some(replacement) = self.delimited(delim, false) else {
            return Err(self.error(UNTERMINATED));
        };
        let replacement = parse_replacement(&replacement);
        let mut subst = Subst {
            regex: None,
            replacement,
            global: false,
            occurrence: 1,
            print: false,
            write: None,
        };
        let mut nocase = false;
        let mut numbered = false;
        loop {
            match self.peek() {
                Some('g') => {
                    self.bump();
                    if subst.global {
                        return Err(self.error("multiple `g' options to `s' command"));
                    }
                    subst.global = true;
                }
                Some('p') => {
                    self.bump();
                    if subst.print {
                        return Err(self.error("multiple `p' options to `s' command"));
                    }
                    subst.print = true;
                }
                Some('i' | 'I') => {
                    self.bump();
                    nocase = true;
                }
                Some('m' | 'M') => {
                    self.bump();
                    return Err(self.error("the `M' modifier is not supported"));
                }
                Some('e') => {
                    self.bump();
                    self.unsandboxed()?;
                    return Err(self.error("the `e' option to `s' is not supported"));
                }
                Some('0'..='9') => {
                    if numbered {
                        self.bump();
                        return Err(self.error("multiple number options to `s' command"));
                    }
                    let number = self.number().unwrap_or(0);
                    if number == 0 {
                        return Err(self.error("number option to `s' command may not be zero"));
                    }
                    subst.occurrence = number;
                    numbered = true;
                }
                Some('w') => {
                    self.bump();
                    self.unsandboxed()?;
                    let name = self.filename()?;
                    subst.write = Some(self.sink(name));
                    break;
                }
                _ => {
                    self.end_of_command("unknown option to `s'")?;
                    break;
                }
            }
        }
        subst.regex = self.regex(&pattern, nocase)?;
        if let Some(index) = subst.regex {
            let groups = self.program.regexes.get(index).map_or(0, Regex::groups);
            let wanted = subst.replacement.iter().find_map(|part| match part {
                Part::Group(group) if *group > groups => Some(*group),
                _ => None,
            });
            if let Some(group) = wanted {
                return Err(
                    self.error(&format!("invalid reference \\{group} on `s' command's RHS"))
                );
            }
        }
        Ok(Kind::Substitute(Box::new(subst)))
    }

    fn transliterate(&mut self) -> Result<Kind, String> {
        const UNTERMINATED: &str = "unterminated `y' command";
        let delim = match self.next() {
            Some(delim) if delim != '\n' && delim != '\\' => delim,
            _ => return Err(self.error(UNTERMINATED)),
        };
        let Some(from) = self.delimited(delim, false) else {
            return Err(self.error(UNTERMINATED));
        };
        let Some(to) = self.delimited(delim, false) else {
            return Err(self.error(UNTERMINATED));
        };
        let from = unescape_y(&from);
        let to = unescape_y(&to);
        if from.len() != to.len() {
            return Err(self.error("strings for `y' command are different lengths"));
        }
        self.end_of_command(EXTRA_CHARACTERS)?;
        Ok(Kind::Translate(from.into_iter().zip(to).collect()))
    }

    /// The text of `a`, `i` or `c`: the GNU one-liner `a text` or the classic `a\` and a newline.
    fn text_argument(&mut self) -> Result<String, String> {
        const EXPECTED: &str = "expected \\ after `a', `c' or `i'";
        self.skip_blanks();
        let mut raw: Vec<char> = Vec::new();
        match self.next() {
            None | Some('\n') => return Err(self.error(EXPECTED)),
            Some('\\') => match self.next() {
                None => return Ok(String::new()),
                Some('\n') => {}
                Some(ch) => raw.push(ch),
            },
            Some(ch) => raw.push(ch),
        }
        loop {
            match self.next() {
                None | Some('\n') => break,
                Some('\\') => match self.next() {
                    None => break,
                    Some(ch) => {
                        raw.push('\\');
                        raw.push(ch);
                    }
                },
                Some(ch) => raw.push(ch),
            }
        }
        let mut text = unescape_text(&raw);
        text.push('\n');
        Ok(text)
    }

    /// Read up to an unescaped `delim`, as GNU's `match_slash` does; `None` when unterminated.
    fn delimited(&mut self, delim: char, regex: bool) -> Option<String> {
        let mut out = String::new();
        loop {
            let ch = self.next()?;
            if ch == '\n' {
                return None;
            }
            if ch == delim {
                return Some(out);
            }
            if ch != '\\' {
                out.push(ch);
                continue;
            }
            let escaped = self.next()?;
            if escaped == 'n' && regex {
                out.push('\n');
            } else if escaped == '\n' || (escaped == delim && (regex || escaped != '&')) {
                out.push(escaped);
            } else {
                out.push('\\');
                out.push(escaped);
            }
        }
    }

    fn label(&mut self) -> String {
        self.skip_blanks();
        let mut out = String::new();
        while let Some(ch) = self.peek() {
            if ch == ';' || ch == '}' || ch.is_whitespace() {
                break;
            }
            out.push(ch);
            self.bump();
        }
        out
    }

    fn filename(&mut self) -> Result<String, String> {
        self.skip_blanks();
        let mut out = String::new();
        while let Some(ch) = self.peek() {
            if ch == '\n' {
                break;
            }
            out.push(ch);
            self.bump();
        }
        if out.is_empty() {
            return Err(self.error("missing filename in r/R/w/W commands"));
        }
        Ok(out)
    }

    fn sink(&mut self, name: String) -> Sink {
        match name.as_str() {
            "/dev/stdout" => Sink::Stdout,
            "/dev/stderr" => Sink::Stderr,
            _ => {
                let index = match self.program.writes.iter().position(|w| *w == name) {
                    Some(index) => index,
                    None => {
                        self.program.writes.push(name);
                        self.program.writes.len().saturating_sub(1)
                    }
                };
                Sink::File(index)
            }
        }
    }

    /// What may follow a command: blanks, then the end, a newline, `;`, `#` or `}`.
    fn end_of_command(&mut self, message: &str) -> Result<(), String> {
        self.skip_blanks();
        match self.peek() {
            None | Some('#' | '}') => Ok(()),
            Some('\n' | ';') => {
                self.bump();
                Ok(())
            }
            Some(_) => {
                self.bump();
                Err(self.error(message))
            }
        }
    }

    /// Point every jump at its label, or past the end for a bare one.
    fn resolve(&mut self) -> Result<(), String> {
        let end = self.program.cmds.len();
        let labels = std::mem::take(&mut self.labels);
        for cmd in &mut self.program.cmds {
            if let Kind::Jump(_, label, target) = &mut cmd.kind {
                *target = if label.is_empty() {
                    end
                } else {
                    labels
                        .iter()
                        .find(|(name, _)| name == label)
                        .map(|(_, index)| *index)
                        .ok_or_else(|| format!("can't find label for jump to `{label}'"))?
                };
            }
        }
        Ok(())
    }

    fn peek(&self) -> Option<char> {
        self.text.get(self.pos).copied()
    }

    fn bump(&mut self) {
        self.pos = self.pos.saturating_add(1);
    }

    fn next(&mut self) -> Option<char> {
        let ch = self.peek();
        if ch.is_some() {
            self.bump();
        }
        ch
    }

    fn skip_blanks(&mut self) {
        while matches!(self.peek(), Some(' ' | '\t')) {
            self.bump();
        }
    }

    fn skip_line(&mut self) {
        while let Some(ch) = self.next() {
            if ch == '\n' {
                break;
            }
        }
    }

    fn number(&mut self) -> Option<usize> {
        let mut value: Option<usize> = None;
        while let Some(digit) = self.peek().and_then(|c| c.to_digit(10)) {
            let digit = usize::try_from(digit).unwrap_or(0);
            value = Some(value.unwrap_or(0).saturating_mul(10).saturating_add(digit));
            self.bump();
        }
        value
    }

    fn error(&self, message: &str) -> String {
        self.error_at(self.pos, message)
    }

    /// Under `--sandbox`, the refusal of a command that names a file or runs one.
    fn unsandboxed(&self) -> Result<(), String> {
        if self.sandbox {
            return Err(self.error("e/r/w commands disabled in sandbox mode"));
        }
        Ok(())
    }

    /// GNU's location prefix: the expression and the characters read of it, or a script file's line.
    fn error_at(&self, pos: usize, message: &str) -> String {
        let last = pos.saturating_sub(1);
        let chunk = self
            .chunks
            .iter()
            .rev()
            .find(|chunk| chunk.start <= last)
            .or(self.chunks.first());
        let Some(chunk) = chunk else {
            return message.to_owned();
        };
        match &chunk.origin {
            Origin::Expr(number) => {
                let local = pos.saturating_sub(chunk.start).min(chunk.len);
                format!("-e expression #{number}, char {local}: {message}")
            }
            Origin::File(name) => {
                let line = self
                    .text
                    .get(chunk.start..last.max(chunk.start))
                    .map_or(0, |read| read.iter().filter(|c| **c == '\n').count())
                    .saturating_add(1);
                format!("file {name} line {line}: {message}")
            }
        }
    }
}
